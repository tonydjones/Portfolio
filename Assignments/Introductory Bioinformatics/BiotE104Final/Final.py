from datetime import datetime, timedelta
import sys
import os
import json
import io
import re
import csv
import pandas as pd

def pam_possibilities(pam_sequence : str) -> set:
    possibilities = list()
    for char in pam_sequence:
        next_character = list()
        if char in {"A", "R", "W", "M", "D", "H", "V", "N"}:
            next_character.append("A")
        if char in {"T", "Y", "W", "K", "B", "D", "H", "N"}:
            next_character.append("T")
        if char in {"C", "Y", "S", "M", "B", "H", "V", "N"}:
            next_character.append("C")
        if char in {"G", "R", "S", "K", "B", "D", "V", "N"}:
            next_character.append("G")
        if not possibilities:
            possibilities = next_character
        else:
            new_possibilities = list()
            for sequence in possibilities:
                for char in next_character:
                    new_possibilities.append(sequence + char)
            possibilities = new_possibilities
    return set(possibilities)

def reverse_sequence(sequence : str) -> str:
    buf = io.StringIO()
    for char in sequence[::-1]:
        if char == "A":
            buf.write("T")
        elif char == "C":
            buf.write("G")
        elif char == "T":
            buf.write("A")
        elif char == "G":
            buf.write("C")
    return buf.getvalue()

def count_mismatch(row):
    return sum(c1 != c2 for c1, c2 in zip(row["hsvAlignment"], row["humanAlignment"]) if "-" not in {c1, c2})

def count_blast_gap(row):
    return len(row["hsvSequence"]) - len(row["hsvAlignment"])

def blast_align(hsv_sequence, human_sequence, matchScore, mismatchPenalty, gapPenalty, seedLength, gapAllowance, provided_target, starting_score, min_score):
    index = 0
    while -1 * index < len(hsv_sequence) and -1 * index < len(human_sequence):
        index -= 1
        if hsv_sequence[index] == human_sequence[index]:
            starting_score += matchScore
        elif starting_score + mismatchPenalty >= min_score:
            starting_score += mismatchPenalty
        else:
            index += 1
            break

    return {
        "algorithm" : "BLAST",
        "hsvSequence" : provided_target,
        "humanSequence" : f"{human_sequence}{provided_target[-1*seedLength:]}",
        "hsvAlignment" : f"{hsv_sequence[index:]}{provided_target[-1*seedLength:]}",
        "humanAlignment" : f"{human_sequence[index:]}{provided_target[-1*seedLength:]}",
        "score" : starting_score,
        "time" : None,
    }

def nw_align(hsv_sequence, human_sequence, matchScore, mismatchPenalty, gapPenalty, seedLength, gapAllowance, provided_target, score_to_beat):
    best_matrix = None
    for x in range(2 * gapAllowance + 1):
        matrix = list()
        for i in range(len(hsv_sequence)+1):
            row = list()
            for j in range(len(human_sequence)+1-x):
                if i == 0:
                    if j == 0:
                        row.append({
                            "value" : 0,
                            "up" : False,
                            "left" : False,
                            "diag" : False
                        })
                    else:
                        row.append({
                            "value" : row[j-1]["value"] + gapPenalty,
                            "up" : False,
                            "left" : True,
                            "diag" : False
                        })
                else:
                    if j == 0:
                        row.append({
                            "value" : matrix[i-1][0]["value"] + gapPenalty,
                            "up" : True,
                            "left" : False,
                            "diag" : False
                        })
                    else:
                        up = matrix[i-1][j]["value"] + gapPenalty
                        left = row[j-1]["value"] + gapPenalty
                        diag = matrix[i-1][j-1]["value"] + (matchScore if hsv_sequence[i-1] == human_sequence[j-1+x] else mismatchPenalty)
                        maximum = max([up, left, diag])
                        row.append({
                            "value" : maximum,
                            "up" : maximum == up,
                            "left" : maximum == left,
                            "diag" : maximum == diag
                        })
            matrix.append(row)
        if not best_matrix or matrix[-1][-1]["value"] > best_matrix[-1][-1]["value"]:
            best_matrix = matrix
    if best_matrix[-1][-1]["value"] < score_to_beat:
        return None
    human_alignment = io.StringIO()
    hsv_alignment = io.StringIO()
    i = -1
    j = -1
    while -1 * i <= len(best_matrix) and -1 * j <= len(best_matrix[0]):
        cell = best_matrix[i][j]
        if cell["diag"]:
            human_alignment.write(human_sequence[j])
            hsv_alignment.write(hsv_sequence[i])
            i -= 1
            j -= 1
        elif cell["up"]:
            human_alignment.write("-")
            hsv_alignment.write(hsv_sequence[i])
            i -= 1
        elif cell["left"]:
            human_alignment.write(human_sequence[j])
            hsv_alignment.write("-")
            j -= 1
        else:
            break

    return {
        "algorithm" : "Needleman_Wunsch",
        "hsvSequence" : provided_target,
        "humanSequence" : f"{human_alignment.getvalue()[::-1].replace("-","")}{provided_target[-1*seedLength:]}",
        "hsvAlignment" : f"{hsv_alignment.getvalue()[::-1]}{provided_target[-1*seedLength:]}",
        "humanAlignment" : f"{human_alignment.getvalue()[::-1]}{provided_target[-1*seedLength:]}",
        "score" : best_matrix[-1][-1]["value"],
        "time" : None
    }

def main():
    # initiate services and global objects
    starting_datetime = datetime.now().strftime("%Y%m%d-%H%M")
    process_name = "Final Project"
    print(f"{process_name} script began at {starting_datetime}")

    # Create output folders, get configurable variables
    wd = os.path.dirname(sys.argv[0])
    output_path = os.path.join(wd, "Output")
    if not os.path.exists(output_path):
        os.makedirs(output_path)
    configuration = dict()
    config_file = os.path.join(output_path, "config.json")
    if os.path.exists(config_file):
        with open(config_file, 'r') as f:
            configuration = json.load(f)
    else:
        configuration = {
            "HSVSource" : os.path.join(wd, "GCF_000859985.2_ViralProj15217_genomic HSV1 Ref.txt"),
            "HSVGenomes" : os.path.join(wd, "HSV1 Strains"),
            "HumanGenome" : os.path.join(wd, "GCF_009914755.1_T2T-CHM13v2.0_genomic.txt"),
            "PAM" : ["NGG"],
            "TargetLength" : 20,
            "SeedLength" : 5,
            "MismatchAllowance" : 5,
            "GapAllowance" : 4,
            "MatchScore" : 1,
            "MismatchPenalty" : -1,
            "GapPenalty" : -2,
            "BLASTMatch" : 1,
            "BLASTMismatch" : -2
        }
        with open(config_file, "w", encoding="utf-8") as f:
            json.dump(configuration, f, indent=4)
    HSVSource = configuration["HSVSource"]
    HSVGenomes = configuration["HSVGenomes"]
    HumanGenome = configuration["HumanGenome"]
    PAM = configuration["PAM"]
    target_length = configuration["TargetLength"]
    seed_length = configuration["SeedLength"]
    MismatchAllowance = configuration["MismatchAllowance"]
    gap_allowance = configuration["GapAllowance"]
    MatchScore = configuration["MatchScore"]
    MismatchPenalty = configuration["MismatchPenalty"]
    GapPenalty = configuration["GapPenalty"]
    BLASTMatch = configuration["BLASTMatch"]
    BLASTMismatch = configuration["BLASTMismatch"]

    pam_sequences = set()
    for sequence in PAM:
        pam_sequences = pam_sequences | pam_possibilities(sequence)
    inverse_pam_sequences = set([reverse_sequence(x) for x in pam_sequences])
    pam_length = len(PAM[0])


    #Get starting targets from HSV Source
    HSVSource_path = os.path.join(output_path, f"HSVSource_targets_{"_".join(sorted(pam_sequences))}.txt")
    if os.path.exists(HSVSource_path):
        with open(HSVSource_path, "r", encoding="utf-8") as file:
            possible_targets = set(file.read().splitlines())
    else:
        possible_targets = set()
        with open(HSVSource, 'r', encoding='utf-8') as file:
            chromosomes = file.read().split(">")
            for chromosome in chromosomes:
                if chromosome:
                    first_newline = chromosome.index("\n")
                    chromosome_title = chromosome[:first_newline]
                    chromosome = re.sub(r'[^AaCcTtGg]', "", chromosome[first_newline:]).upper()
                    if chromosome_title.__contains__("join("):
                        exons = list()
                        index = chromosome_title.find("join(") + len("join(")
                        end_index = chromosome_title[index:].find(")") + index
                        exon_loci = chromosome_title[index:end_index].split(",")
                        for loci in exon_loci:
                            locus = loci.split("..")
                            exon_length = int(locus[1]) - int(locus[0]) + 1
                            exons.append(chromosome[:exon_length])
                            chromosome = chromosome[exon_length:]
                    else:
                        exons = [chromosome]
                    for exon in exons:
                        exon_length = len(exon)
                        indices = dict()
                        for pam in pam_sequences:
                            if exon.find(pam) != -1:
                                indices[pam] = ("pam",exon.find(pam))
                        for inverse_pam in inverse_pam_sequences:
                            if exon.find(inverse_pam) != -1:
                                indices[inverse_pam] = ("inverse",exon.find(inverse_pam))
                        while indices:
                            next_pam = min(indices.items(), key=lambda x: x[1][1])
                            pam = next_pam[0]
                            orientation = next_pam[1][0]
                            next_index = next_pam[1][1]
                            if orientation == "pam":
                                if next_index >= target_length:
                                    possible_targets.add(exon[next_index - target_length : next_index])
                                if exon.find(pam, next_index + 1) != -1:
                                    indices[pam] = ("pam", exon.find(pam, next_index + 1))
                                else:
                                    indices.pop(pam)

                            elif orientation == "inverse":
                                if next_index <= exon_length - (pam_length + target_length):
                                    possible_targets.add(reverse_sequence(exon[next_index + pam_length: next_index + pam_length + target_length]))
                                if exon.find(pam, next_index + 1) != -1:
                                    indices[pam] = ("inverse", exon.find(pam, next_index + 1))
                                else:
                                    indices.pop(pam)

        with open(HSVSource_path, 'w', encoding='utf-8') as output:
            output.write("\n".join(possible_targets))

    #Remove any targets that aren't universal across HSV strains
    universal_target_path = os.path.join(output_path, f"HSV_universal_targets_{"_".join(sorted(pam_sequences))}.txt")
    if os.path.exists(universal_target_path):
        with open(universal_target_path, "r", encoding="utf-8") as file:
            universal_targets = set(file.read().splitlines())
    else:
        for HSVGenome in os.listdir(HSVGenomes):
            with open(os.path.join(HSVGenomes, HSVGenome), 'r', encoding='utf-8') as file:
                chromosomes = file.read().split(">")
                for chromosome in chromosomes:
                    if chromosome:
                        first_newline = chromosome.index("\n")
                        chromosome_title = chromosome[:first_newline]
                        chromosome = re.sub(r'[^AaCcTtGg]', "", chromosome[first_newline:]).upper()
                        if chromosome_title.__contains__("join("):
                            exons = list()
                            index = chromosome_title.find("join(") + len("join(")
                            end_index = chromosome_title[index:].find(")") + index
                            exon_loci = chromosome_title[index:end_index].split(",")
                            for loci in exon_loci:
                                locus = loci.split("..")
                                exon_length = int(locus[1]) - int(locus[0]) + 1
                                exons.append(chromosome[:exon_length])
                                chromosome = chromosome[exon_length:]
                        else:
                            exons = [chromosome]
                        for exon in exons:
                            exon_length = len(exon)
                            for target in possible_targets.copy():
                                indices = dict()
                                if exon.find(target) != -1:
                                    indices[target] = ("target",exon.find(target))
                                reverse_target = reverse_sequence(target)
                                if exon.find(reverse_target) != -1:
                                    indices[reverse_target] = ("reverse",exon.find(reverse_target))
                                while indices:
                                    next_target_package = min(indices.items(), key=lambda x: x[1][1])
                                    next_target = next_target_package[0]
                                    orientation = next_target_package[1][0]
                                    next_index = next_target_package[1][1]
                                    if orientation == "target":
                                        if next_index <= exon_length - (target_length + pam_length) and exon[next_index+target_length:next_index+target_length+pam_length] in pam_sequences:
                                            break
                                        if exon.find(next_target, next_index + 1) != -1:
                                            indices[next_target] = ("target", exon.find(next_target, next_index + 1))
                                        else:
                                            indices.pop(next_target)

                                    elif orientation == "reverse":
                                        if next_index >= pam_length and exon[next_index-pam_length:next_index] in inverse_pam_sequences:      
                                            break
                                        if exon.find(next_target, next_index + 1) != -1:
                                            indices[next_target] = ("reverse", exon.find(next_target, next_index + 1))
                                        else:
                                            indices.pop(next_target)
                                if not indices:
                                    possible_targets.remove(target)
        universal_targets = possible_targets
        with open(universal_target_path, 'w', encoding='utf-8') as output:
            output.write("\n".join(universal_targets))

    #Remove targets that have an exact match in human genome
    filtered_target_path = os.path.join(output_path, f"HSV_filtered_targets_{"_".join(sorted(pam_sequences))}.txt")
    temp_filtered_target_path = os.path.join(output_path, f"HSV_filtered_targets_{"_".join(sorted(pam_sequences))}_temp.txt")
    if os.path.exists(filtered_target_path):
        with open(filtered_target_path, "r", encoding="utf-8") as file:
            filtered_targets = set(file.read().splitlines())
    elif os.path.exists(temp_filtered_target_path):
        with open(temp_filtered_target_path, "r", encoding="utf-8") as file:
            filtered_targets = set(file.read().splitlines())
    else:
        filtered_targets = universal_targets

    #Iterate through filtered targets, and for each target check each algorithm, save results
    analysis_results_path = os.path.join(output_path, "analysis.csv")
    cumulative_results_path = os.path.join(output_path, "results.csv")
    if os.path.exists(cumulative_results_path):
        cumulative_results = pd.read_csv(cumulative_results_path)
    else:
        cumulative_results = pd.DataFrame()

    with open(HumanGenome, 'r', encoding='utf-8') as file:
        chromosomes = file.read().split(">")
        for target in filtered_targets:
            #Check if we've already done this target
            if not cumulative_results.empty and target in cumulative_results["hsvSequence"]:
                continue
            print(f"{target}: Not yet processed")

            results = list()

            #first algorithm test: run through human genome looking for Cas9 sites with matching seed sequence, each time you find a unique one compare to target sequence via Needleman-Wunsch
            nw_results = [{
                "algorithm" : "Needleman_Wunsch",
                "hsvSequence" : target,
                "humanSequence" : None,
                "hsvAlignment" : None,
                "humanAlignment" : None,
                "score" : GapPenalty * (target_length + gap_allowance),
                "time" : None
            }]
            human_targets = set()
            hsv_align = target[:-1 * seed_length]
            algo_start = datetime.now()
            for chromosome in chromosomes:
                if chromosome:
                    first_newline = chromosome.index("\n")
                    chromosome_title = chromosome[:first_newline]
                    chromosome = re.sub(r'[^AaCcTtGg]', "", chromosome[first_newline:]).upper()
                    if chromosome_title.__contains__("join("):
                        exons = list()
                        index = chromosome_title.find("join(") + len("join(")
                        end_index = chromosome_title[index:].find(")") + index
                        exon_loci = chromosome_title[index:end_index].split(",")
                        for loci in exon_loci:
                            locus = loci.split("..")
                            exon_length = int(locus[1]) - int(locus[0]) + 1
                            exons.append(chromosome[:exon_length])
                            chromosome = chromosome[exon_length:]
                    else:
                        exons = [chromosome]
                    for exon in exons:
                        exon_length = len(exon)
                        indices = dict()
                        seed = target[-1*seed_length:]
                        for pam in pam_sequences:
                            seed_sequence = f"{seed}{pam}"
                            if exon.find(seed_sequence) != -1:
                                indices[seed_sequence] = ("pam",exon.find(seed_sequence))
                            inverse_seed = reverse_sequence(seed_sequence)
                            if exon.find(inverse_seed) != -1:
                                indices[inverse_seed] = ("inverse",exon.find(inverse_seed))
                        while indices:
                            next_pam = min(indices.items(), key=lambda x: x[1][1])
                            pam = next_pam[0]
                            orientation = next_pam[1][0]
                            next_index = next_pam[1][1]
                            if orientation == "pam":
                                if next_index >= target_length - gap_allowance - seed_length:
                                    human_sequence = exon[max(next_index - (target_length - seed_length + gap_allowance), 0) : next_index]
                                    if human_sequence not in human_targets:
                                        human_targets.add(human_sequence)
                                        align_results = nw_align(hsv_align, human_sequence, MatchScore, MismatchPenalty, GapPenalty, seed_length, gap_allowance, target, nw_results[0]["score"])
                                        if not align_results:
                                            pass
                                        elif align_results["score"] > nw_results[0]["score"]:
                                            nw_results = [align_results]
                                        elif align_results["score"] == nw_results[0]["score"]:
                                            nw_results.append(align_results)

                                if exon.find(pam, next_index + 1) != -1:
                                    indices[pam] = ("pam", exon.find(pam, next_index + 1))
                                else:
                                    indices.pop(pam)

                            elif orientation == "inverse":
                                if next_index <= exon_length - (pam_length + target_length - gap_allowance):
                                    human_sequence = reverse_sequence(exon[next_index + pam_length + seed_length: min(next_index + pam_length + target_length + gap_allowance, exon_length)])
                                    if human_sequence not in human_targets:
                                        human_targets.add(human_sequence)
                                        align_results = nw_align(hsv_align, human_sequence, MatchScore, MismatchPenalty, GapPenalty, seed_length, gap_allowance, target, nw_results[0]["score"]) 
                                        if not align_results:
                                            pass
                                        elif align_results["score"] > nw_results[0]["score"]:
                                            nw_results = [align_results]
                                        elif align_results["score"] == nw_results[0]["score"]:
                                            nw_results.append(align_results)

                                if exon.find(pam, next_index + 1) != -1:
                                    indices[pam] = ("inverse", exon.find(pam, next_index + 1))
                                else:
                                    indices.pop(pam)

            algo_end = datetime.now()
            algo_duration = (algo_end - algo_start) / timedelta(milliseconds=1)
            for result in nw_results:
                result["time"] = algo_duration
            results += nw_results
            print(f"{target}: First algorithm completed")
        
            #second algorithm test: BLAST the human genome for similar sequences to the HSV Cas9 target site
            min_score = (MismatchAllowance * BLASTMismatch) + (BLASTMatch * (target_length - MismatchAllowance - seed_length))
            blast_results = [{
                "algorithm" : "BLAST",
                "hsvSequence" : target,
                "humanSequence" : None,
                "hsvAlignment" : None,
                "humanAlignment" : "",
                "score" : BLASTMismatch * (target_length),
                "time" : None
            }]
            human_targets = set()
            hsv_align = target[:-1 * seed_length]
            algo_start = datetime.now()
            for chromosome in chromosomes:
                if chromosome:
                    first_newline = chromosome.index("\n")
                    chromosome_title = chromosome[:first_newline]
                    chromosome = re.sub(r'[^AaCcTtGg]', "", chromosome[first_newline:]).upper()
                    if chromosome_title.__contains__("join("):
                        exons = list()
                        index = chromosome_title.find("join(") + len("join(")
                        end_index = chromosome_title[index:].find(")") + index
                        exon_loci = chromosome_title[index:end_index].split(",")
                        for loci in exon_loci:
                            locus = loci.split("..")
                            exon_length = int(locus[1]) - int(locus[0]) + 1
                            exons.append(chromosome[:exon_length])
                            chromosome = chromosome[exon_length:]
                    else:
                        exons = [chromosome]
                    for exon in exons:
                        exon_length = len(exon)
                        indices = dict()
                        seed = target[-1*seed_length:]
                        for pam in pam_sequences:
                            seed_sequence = f"{seed}{pam}"
                            if exon.find(seed_sequence) != -1:
                                indices[seed_sequence] = ("pam",exon.find(seed_sequence))
                            inverse_seed = reverse_sequence(seed_sequence)
                            if exon.find(inverse_seed) != -1:
                                indices[inverse_seed] = ("inverse",exon.find(inverse_seed))
                        while indices:
                            next_pam = min(indices.items(), key=lambda x: x[1][1])
                            pam = next_pam[0]
                            orientation = next_pam[1][0]
                            next_index = next_pam[1][1]
                            if orientation == "pam":
                                if next_index >= target_length - gap_allowance - seed_length:
                                    human_sequence = exon[max(next_index - (target_length - seed_length + gap_allowance), 0) : next_index]
                                    if human_sequence not in human_targets:
                                        human_targets.add(human_sequence)
                                        align_results = blast_align(hsv_align, human_sequence, BLASTMatch, BLASTMismatch, GapPenalty, seed_length, gap_allowance, target, len(pam) * BLASTMatch, min_score)
                                        if len(align_results["humanAlignment"]) > len(blast_results[0]["humanAlignment"]) or (len(align_results["humanAlignment"]) == len(blast_results[0]["humanAlignment"]) and align_results["score"] > blast_results[0]["score"]):
                                            blast_results = [align_results]
                                        elif len(align_results["humanAlignment"]) == len(blast_results[0]["humanAlignment"]) and align_results["score"] == blast_results[0]["score"]:
                                            blast_results.append(align_results) 

                                if exon.find(pam, next_index + 1) != -1:
                                    indices[pam] = ("pam", exon.find(pam, next_index + 1))
                                else:
                                    indices.pop(pam)

                            elif orientation == "inverse":
                                if next_index <= exon_length - (pam_length + target_length - gap_allowance):
                                    human_sequence = reverse_sequence(exon[next_index + pam_length + seed_length: min(next_index + pam_length + target_length + gap_allowance, exon_length)])
                                    if human_sequence not in human_targets:
                                        human_targets.add(human_sequence)
                                        align_results = blast_align(hsv_align, human_sequence, BLASTMatch, BLASTMismatch, GapPenalty, seed_length, gap_allowance, target, len(pam) * BLASTMatch, min_score) 
                                        if len(align_results["humanAlignment"]) > len(blast_results[0]["humanAlignment"]) or (len(align_results["humanAlignment"]) == len(blast_results[0]["humanAlignment"]) and align_results["score"] > blast_results[0]["score"]):
                                            blast_results = [align_results]
                                        elif len(align_results["humanAlignment"]) == len(blast_results[0]["humanAlignment"]) and align_results["score"] == blast_results[0]["score"]:
                                            blast_results.append(align_results) 
                                if exon.find(pam, next_index + 1) != -1:
                                    indices[pam] = ("inverse", exon.find(pam, next_index + 1))
                                else:
                                    indices.pop(pam)
            algo_end = datetime.now()
            algo_duration = (algo_end - algo_start) / timedelta(milliseconds=1)
            for result in blast_results:
                result["time"] = algo_duration
            results += blast_results
            print(f"{target}: Second Algorithm Completed")

            cumulative_results = pd.concat([cumulative_results, pd.DataFrame(results)])
            algorithm_types = cumulative_results["algorithm"].unique()
            targets = cumulative_results["hsvSequence"].unique()
            analysis = list()
            for algo in algorithm_types:
                algo_analysis = {
                    "targetsProcessed" : len(targets), 
                    "algorithm" : algo
                }
                algo_results = cumulative_results[cumulative_results["algorithm"] == algo]

                #number of optimal matches
                algo_analysis["matchesPerTarget"] = len(algo_results) / float(len(targets))

                #time to find optimal matches
                algo_analysis["timeToCompletePerTarget"] = algo_results.drop_duplicates(subset=['hsvSequence'])["time"].mean()

                #number of gaps in optimal matches
                if algo == "BLAST":
                    algo_analysis["gapCountPerMatch"] = algo_results.apply(count_blast_gap, axis=1).mean()
                else:
                    algo_analysis["gapCountPerMatch"] = (algo_results['hsvAlignment'].str.count('-').sum() + algo_results['humanAlignment'].str.count('-').sum()) / float(len(algo_results))

                #number of mismatches in optimal matches
                algo_analysis["mismatchCountPerMatch"] = algo_results.apply(count_mismatch, axis=1).mean()

                #minimum optimal score
                algo_analysis["minimumOptimalScore"] = algo_results["score"].min()

                #maximum optimal score
                algo_analysis["maximumOptimalScore"] = algo_results["score"].max()

                #average optimal score
                algo_analysis["averageOptimalScore"] = algo_results.drop_duplicates(subset=['hsvSequence'])["score"].mean()

                #agreements with other algorithms
                algo_analysis["totalAgreementsPerTarget"] = 0
                total_agreements = 0
                for non_algo in [x for x in algorithm_types if x != algo]:
                    non_algo_results = cumulative_results[cumulative_results["algorithm"] == non_algo]
                    agreement_count = len(pd.merge(algo_results, non_algo_results, on=['hsvSequence', 'humanSequence'], how='inner'))
                    total_agreements += agreement_count
                    algo_analysis[f"{non_algo}AgreementsPerTarget"] = agreement_count / float(len(targets))
                algo_analysis["totalAgreementsPerTarget"] = total_agreements / float(len(targets))

                analysis.append(algo_analysis)

            counter = ""
            while True:
                try:
                    cumulative_results.to_csv(f"{cumulative_results_path.removesuffix(".csv")}{counter}.csv", index=False)
                    pd.DataFrame(analysis).to_csv(f"{analysis_results_path.removesuffix(".csv")}{counter}.csv", index=False)
                    break
                except:
                    counter = counter + 1 if counter else "1"

            print(f"{target}: Cumulative Results Analyzed And Saved")

                    

if __name__ == "__main__":
    main()